use super::super::test_support::Fixture;
use super::plantuml_tests::additional_mutations;
use super::plantuml_tests::replace_legacy_resolver;
use std::path::Path;

const LOADED_RESOLVER_MUTATIONS: &[(&str, &str, &str)] = &[
    (
        "let env_value = if runtime_path.is_none() {\n            env_name.and_then(std::env::var_os)\n        } else {\n            None\n        };",
        "let env_value = None;",
        "runtime-path-resolver:loaded-env",
    ),
    (
        "let bundled = runtime_path.is_none() && env_name.is_some() && env_value.is_none();",
        "let bundled = false;",
        "runtime-path-resolver:loaded-origin",
    ),
    (
        "let path = match runtime_path {",
        "let path = match other {",
        "runtime-path-resolver:loaded-path",
    ),
    (
        "match kind {\n            DiagramKind::Mermaid => Some(\"MERMAID_JS\"),\n            DiagramKind::Drawio => Some(\"DRAWIO_JS\"),\n            DiagramKind::MathJax => Some(\"MATHJAX_JS\"),\n            DiagramKind::PlantUml => None,\n        }",
        "None",
        "runtime-path-resolver:loaded-env",
    ),
    (
        "DiagramKind::Drawio => Some(\"DRAWIO_JS\"),",
        "",
        "runtime-path-resolver:loaded-env",
    ),
    (
        ") -> Result<PathBuf, RenderError> {\n        match kind {",
        ") -> Result<PathBuf, RenderError> {\n        match other {",
        "runtime-path-resolver:loaded-path",
    ),
    (
        "MathJaxRendererOps::resolve_mathjax_js_with_env(\n                env_value,\n                MathJaxRendererOps::default_install_path(),\n            )",
        "other",
        "runtime-path-resolver:loaded-path",
    ),
    (
        ".map_err(RenderError::RuntimeResolution)\n    }\n\n    fn make_renderer(",
        ".unwrap_or_default()\n    }\n\n    fn make_renderer(",
        "runtime-path-resolver:loaded-path",
    ),
    (
        "let path = match runtime_path {\n            Some(path) => path,\n            None => Self::resolve_selected_path(kind, env_value, plantuml_cache_dir)?,\n        };",
        "let path = runtime_path;",
        "runtime-path-resolver:loaded-path",
    ),
    (
        "None => Self::resolve_selected_path(kind, env_value, plantuml_cache_dir)?,",
        "None => Self::resolve_selected_path(kind, env_value, plantuml_cache_dir)?,\n            _ => other,",
        "runtime-path-resolver:loaded-path",
    ),
    (
        "Ok((path, renderer))",
        "(path, renderer)",
        "runtime-path-resolver:loaded-result",
    ),
    (
        "let env_name = Self::runtime_env_name(kind);",
        "let env_name = Self::runtime_env_name(other);",
        "runtime-path-resolver:loaded-env",
    ),
    (
        "let env_value = if runtime_path.is_none() {",
        "let env_value = if runtime_path.is_some() {",
        "runtime-path-resolver:loaded-env",
    ),
    (
        "None => Self::resolve_selected_path(kind, env_value, plantuml_cache_dir)?,",
        "None => Self::resolve_selected_path(kind, other, plantuml_cache_dir)?,",
        "runtime-path-resolver:loaded-path",
    ),
    (
        "Self::make_renderer(kind, &path, bundled)",
        "Self::make_renderer(kind, &other, bundled)",
        "runtime-path-resolver:loaded-renderer",
    ),
    (
        "Ok((path, renderer))",
        "Ok((renderer, path))",
        "runtime-path-resolver:loaded-result",
    ),
    (
        "DiagramKind::MathJax => Some(\"MATHJAX_JS\")",
        "DiagramKind::MathJax => Some(\"WRONG_JS\")",
        "runtime-path-resolver:loaded-env",
    ),
    (
        "runtime_path.is_none() && env_name.is_some() && env_value.is_none()",
        "runtime_path.is_none() && env_name.is_some() && env_value.is_some()",
        "runtime-path-resolver:loaded-origin",
    ),
    (
        "MathJaxRenderer::with_bundled_runtime_path(path)",
        "MathJaxRenderer::with_runtime_path(path)",
        "runtime-path-resolver:loaded-renderer",
    ),
    (
        "env_name.and_then(std::env::var_os)",
        "env_name.and_then(std::env::var)",
        "runtime-path-resolver:loaded-env",
    ),
    (
        "runtime_path.is_none() && env_name.is_some() && env_value.is_none()",
        "runtime_path.is_none() || env_name.is_some() || env_value.is_none()",
        "runtime-path-resolver:loaded-origin",
    ),
    (
        "Some(path) => path,",
        "Some(path) => other,",
        "runtime-path-resolver:loaded-path",
    ),
    (
        "None => Self::resolve_selected_path(kind, env_value, plantuml_cache_dir)?,",
        "None => Self::resolve_selected_path(kind, env_value, plantuml_cache_dir),",
        "runtime-path-resolver:loaded-path",
    ),
    (
        "Self::make_renderer(kind, &path, bundled)",
        "Self::make_renderer(kind, &path, false)",
        "runtime-path-resolver:loaded-renderer",
    ),
    (
        "let path = path.to_path_buf();",
        "let path = PathBuf::new();",
        "runtime-path-resolver:loaded-renderer",
    ),
    (
        "let path = path.to_path_buf();\n        match kind {",
        "let path = path.to_path_buf();\n        match other {",
        "runtime-path-resolver:loaded-renderer",
    ),
    (
        "DiagramKind::MathJax => Box::new(if bundled {",
        "DiagramKind::MathJax => other(if bundled {",
        "runtime-path-resolver:loaded-renderer",
    ),
    (
        "DiagramKind::MathJax => Box::new(if bundled {",
        "DiagramKind::MathJax => Box::new(other, if bundled {",
        "runtime-path-resolver:loaded-renderer",
    ),
    (
        "MathJaxRenderer::with_runtime_path(path)",
        "MathJaxRenderer::with_bundled_runtime_path(path)",
        "runtime-path-resolver:loaded-renderer",
    ),
    (
        "MathJaxRendererOps::default_install_path(),",
        "MathJaxRendererOps::default_install_path(other),",
        "runtime-path-resolver:loaded-path",
    ),
    (
        "Ok((path, renderer))",
        "Ok((path, renderer, bundled))",
        "runtime-path-resolver:loaded-result",
    ),
    (
        "DiagramKind::MathJax => Some(\"MATHJAX_JS\"),",
        "DiagramKind::MathJax => None,",
        "runtime-path-resolver:loaded-env",
    ),
];

pub(super) fn reject_loaded_mutations(fixture: &Fixture) -> Result<(), Box<dyn std::error::Error>> {
    fixture.reject_unique_mutations(
        super::RUST_INPUTS[super::MATHJAX_RUNTIME_PATH_RESOLVER_INDEX],
        additional_mutations::CASES,
    )?;
    fixture.reject_unique_mutations(
        super::RUST_INPUTS[super::MATHJAX_RUNTIME_PATH_RESOLVER_INDEX],
        LOADED_RESOLVER_MUTATIONS,
    )
}

pub(super) fn reject_non_match_dispatch_receiver(
    fixture: &Fixture,
    resolver: &str,
    original: &Path,
) -> Result<(), Box<dyn std::error::Error>> {
    replace_legacy_resolver(fixture, resolver, "match kind {", "(match kind {")?;
    replace_legacy_resolver(
        fixture,
        resolver,
        "        }\n        .map_err(RenderError::RuntimeResolution)",
        "        })\n        .map_err(RenderError::RuntimeResolution)",
    )?;
    fixture.reject("runtime-path-resolver:dispatch")?;
    fixture.restore_from(resolver, original)?;
    Ok(())
}
