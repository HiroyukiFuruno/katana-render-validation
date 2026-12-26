use super::*;

pub(super) fn reject_v8_and_registration_changes(
    fixture: &Fixture,
    repository: &Path,
) -> Result<(), Box<dyn std::error::Error>> {
    reject_v8_support_mutations(fixture, repository)?;
    reject_v8_runtime_mutations()
}

fn reject_v8_support_mutations(
    fixture: &Fixture,
    repository: &Path,
) -> Result<(), Box<dyn std::error::Error>> {
    let v8_helper = RUST_INPUTS[V8_SCRIPT_ORIGIN_HELPER_INDEX];
    let original = repository.join(v8_helper);
    fixture.replace(v8_helper, "origin_name.into(),", "source.into(),")?;
    fixture.reject("v8-script-origin-helper:origin")?;
    fixture.restore_from(v8_helper, &original)?;

    let registration = RUST_INPUTS[LIB_MODULE_REGISTRATION_INDEX];
    let original = repository.join(registration);
    fixture.replace(registration, "mod v8_script;", "pub mod v8_script;")?;
    fixture.reject("v8-script-origin-helper:module-registration")?;
    fixture.restore_from(registration, &original)?;

    Ok(())
}

fn reject_v8_runtime_mutations() -> Result<(), Box<dyn std::error::Error>> {
    let v8_runtime = RUST_INPUTS[DIAGRAM_JS_RUNTIME_INDEX];
    reject_v8_allocation_mutations(v8_runtime)?;
    reject_v8_compile_mutations(v8_runtime)?;
    reject_v8_result_mutations(v8_runtime)
}

fn reject_v8_allocation_mutations(v8_runtime: &str) -> Result<(), Box<dyn std::error::Error>> {
    for (before, after, expected) in [
        (
            "v8::String::new(scope, script_code)",
            "v8::String::new(scope, script.name)",
            "v8-compile-order:allocation",
        ),
        (
            "v8::String::new(scope, script.name)",
            "v8::String::new(scope, script_code)",
            "v8-compile-order:allocation",
        ),
        (
            "script.code.as_ref()",
            "script.name.as_ref()",
            "v8-compile-order:method:as_ref",
        ),
    ] {
        let isolated = mathjax_fixture()?;
        assert!(
            std::fs::read_to_string(isolated.root().join(v8_runtime))?.contains(before),
            "missing v8 allocation mutation: {before}"
        );
        isolated.replace(v8_runtime, before, after)?;
        isolated.reject(expected)?;
    }
    Ok(())
}

fn reject_v8_compile_mutations(v8_runtime: &str) -> Result<(), Box<dyn std::error::Error>> {
    for (before, after, expected) in [
        (
            "ScriptCompiler::compile_with_origin(scope, source, origin_name)",
            "ScriptCompiler::compile(scope, source)",
            "v8-compile-order:compile",
        ),
        (
            "required(v8::String::new(scope, script_code), SOURCE_ALLOC_ERR)",
            "maybe_required(v8::String::new(scope, script_code), SOURCE_ALLOC_ERR)",
            "v8-compile-order:required",
        ),
        (
            "let resolved = resolve_value(scope, value)?;",
            "let _extra = value;\n    let resolved = resolve_value(scope, value)?;",
            "v8-compile-order:statement-count",
        ),
    ] {
        let isolated = mathjax_fixture()?;
        assert!(
            std::fs::read_to_string(isolated.root().join(v8_runtime))?.contains(before),
            "missing v8 compile mutation: {before}"
        );
        isolated.replace(v8_runtime, before, after)?;
        isolated.reject(expected)?;
    }
    Ok(())
}

fn reject_v8_result_mutations(v8_runtime: &str) -> Result<(), Box<dyn std::error::Error>> {
    for (before, after, expected) in [
        (
            "script.run(scope)",
            "script.run(other_scope)",
            "v8-compile-order:run",
        ),
        (
            "exception_message(scope)",
            "exception_message(other_scope)",
            "v8-compile-order:compile",
        ),
        (
            "resolve_value(scope, value)",
            "resolve_value(other_scope, value)",
            "resolve",
        ),
    ] {
        let isolated = mathjax_fixture()?;
        assert!(
            std::fs::read_to_string(isolated.root().join(v8_runtime))?.contains(before),
            "missing v8 mutation: {before}"
        );
        isolated.replace(v8_runtime, before, after)?;
        isolated.reject(expected)?;
    }
    Ok(())
}
