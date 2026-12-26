#[path = "resource_snapshot_shape_cache_cases.rs"]
mod cache_cases;
#[path = "resource_snapshot_shape_metadata_cases.rs"]
mod metadata_cases;
pub(super) use cache_cases::CASES as CACHE_CASES;
pub(super) use metadata_cases::CASES as METADATA_CASES;

#[test]
fn cache_guard_accepts_equivalent_condition_and_weight_order()
-> Result<(), Box<dyn std::error::Error>> {
    let fixture = super::mathjax_fixture()?;
    let input = super::RUST_INPUTS[super::super::super::source::RESOURCE_BYTES_INPUT_INDEX];
    let condition = "snapshot.identity.modified.is_some() && weight <= CACHE_BYTES as usize";
    for replacement in [
        "(snapshot.identity.modified.is_some()) && (weight <= CACHE_BYTES as usize)",
        "weight <= CACHE_BYTES as usize && snapshot.identity.modified.is_some()",
        "snapshot.identity.modified.is_some() && CACHE_BYTES as usize >= weight",
        "!snapshot.identity.modified.is_none() && weight <= (CACHE_BYTES as usize)",
        "(&snapshot.identity.modified).is_some() && weight <= CACHE_BYTES as (usize)",
    ] {
        fixture.replace(input, condition, replacement)?;
        super::inspect_root(fixture.root())?;
        fixture.restore(input)?;
    }
    let weight = "let weight = snapshot\n            .bytes()\n            .len()\n            .saturating_add(path.as_os_str().len())\n            .saturating_add(ENTRY_OVERHEAD);";
    for replacement in [
        "let weight = path.as_os_str().len().saturating_add(snapshot.bytes().len()).saturating_add(ENTRY_OVERHEAD);",
        "let weight: usize = (snapshot.bytes().len().saturating_add(path.as_os_str().len()).saturating_add(ENTRY_OVERHEAD));",
    ] {
        fixture.replace(input, weight, replacement)?;
        super::inspect_root(fixture.root())?;
        fixture.restore(input)?;
    }
    Ok(())
}

#[test]
fn cache_guard_accepts_equivalent_pending_receiver() -> Result<(), Box<dyn std::error::Error>> {
    let fixture = super::mathjax_fixture()?;
    let input = super::RUST_INPUTS[super::super::super::source::RESOURCE_BYTES_INPUT_INDEX];
    for replacement in [
        "(&cache).run_pending_tasks();",
        "(cache.run_pending_tasks());",
    ] {
        fixture.replace(input, "cache.run_pending_tasks();", replacement)?;
        super::inspect_root(fixture.root())?;
        fixture.restore(input)?;
    }
    Ok(())
}
