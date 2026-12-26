use super::*;

#[path = "call_binding_route_tests.rs"]
mod call_binding_route_tests;
#[path = "call_binding_source_reader_tests.rs"]
mod call_binding_source_reader_tests;

pub(super) fn reject_mutations(
    fixture: &Fixture,
    relative: &str,
    mutations: &[(&str, &str, &str)],
) -> Result<(), Box<dyn std::error::Error>> {
    let original = repository_root()?.join(relative);
    for (before, after, diagnostic) in mutations {
        fixture.replace(relative, before, after)?;
        fixture
            .reject(diagnostic)
            .map_err(|error| format!("mutation {before:?} => {after:?}: {error}"))?;
        fixture.restore_from(relative, &original)?;
    }
    Ok(())
}
