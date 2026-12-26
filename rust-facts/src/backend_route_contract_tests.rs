use super::backend_route_cases::BACKEND_ROUTE_MUTATIONS;
use super::*;

#[test]
fn rejects_backend_route_changes_at_their_contract_boundary()
-> Result<(), Box<dyn std::error::Error>> {
    let fixture = mathjax_fixture()?;
    let relative = RUST_INPUTS[4];
    let source = std::fs::read_to_string(repository_root()?.join(relative))?;
    for (before, _, _) in BACKEND_ROUTE_MUTATIONS {
        assert_eq!(
            source.matches(before).count(),
            1,
            "mutation anchor: {before}"
        );
    }
    super::call_binding_tests::reject_mutations(&fixture, relative, BACKEND_ROUTE_MUTATIONS)?;
    super::call_binding_tests::reject_mutations(
        &fixture,
        relative,
        backend_route_edge_mutations::CASES,
    )?;
    fixture.reject_unique_mutations(relative, mathjax_backend_shape_mutations::CASES)
}
