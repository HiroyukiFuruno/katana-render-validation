use super::*;

const MATERIALIZER_BODY_MUTATIONS: &[(&str, &str, &str)] = &[
    (
        "if Self::exists_with_same_bytes(&path)? {",
        "if Self::exists_with_same_bytes(&parent)? {",
        "default-materializer:existing-byte-guard",
    ),
    (
        "let Some(parent) = path.parent() else {",
        "let Some(parent) = path.file_name() else {",
        "default-materializer:parent-binding",
    ),
    (
        "std::fs::create_dir_all(parent).map_err(runtime_asset_error)?;",
        "std::fs::create_dir(parent).map_err(runtime_asset_error)?;",
        "default-materializer:create-parent",
    ),
    (
        "std::fs::write(&path, MathJaxRuntimeScripts::runtime_source())",
        "std::fs::write(&path, String::new())",
        "default-materializer:write-source",
    ),
    (
        "        Ok(path)\n    }\n\n    fn exists_with_same_bytes",
        "        Ok(parent.to_path_buf())\n    }\n\n    fn exists_with_same_bytes",
        "default-materializer:return-path",
    ),
];
#[test]
fn mathjax_materializer_body_rejects_each_changed_file_operation()
-> Result<(), Box<dyn std::error::Error>> {
    let fixture = fixture()?;
    let renderer = RUST_INPUTS[0];
    let source = std::fs::read_to_string(repository_root()?.join(renderer))?;
    for (before, _, _) in MATERIALIZER_BODY_MUTATIONS {
        assert_eq!(
            source.matches(before).count(),
            1,
            "mutation anchor: {before}"
        );
    }
    for (before, after, issue) in MATERIALIZER_BODY_MUTATIONS {
        fixture.replace(renderer, before, after)?;
        fixture.reject(issue)?;
        fixture.restore(renderer)?;
        inspect_root(fixture.root())?;
    }
    Ok(())
}
