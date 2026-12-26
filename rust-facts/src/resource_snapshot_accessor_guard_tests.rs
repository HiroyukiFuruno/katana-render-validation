use super::super::super::{RUST_INPUTS, mathjax_fixture};

#[test]
fn snapshot_cache_rejects_discarded_cache_lookup() -> Result<(), Box<dyn std::error::Error>> {
    let fixture = mathjax_fixture()?;
    fixture.reject_unique_mutations(
        RUST_INPUTS[super::super::super::super::source::RESOURCE_BYTES_INPUT_INDEX],
        &[
            (
                "        Some(snapshot)\n    }\n\n    fn remember(",
                "        Some(snapshot);\n    }\n\n    fn remember(",
                "resource-loader:tail",
            ),
            (
                ".filter(|snapshot| snapshot.identity == *identity)?;",
                ".filter(|snapshot| snapshot.identity == *identity);",
                "resource-loader:cache",
            ),
            (
                ".filter(|snapshot| snapshot.identity == *identity)",
                ".filter(|snapshot| snapshot.identity == *(&snapshot.identity))",
                "resource-loader:cache",
            ),
            (
                ".filter(|snapshot| snapshot.identity == *identity)",
                ".filter(|snapshot| snapshot.identity != *identity)",
                "resource-loader:cache",
            ),
        ],
    )
}

#[test]
fn snapshot_cache_rejects_caching_without_modified_timestamp()
-> Result<(), Box<dyn std::error::Error>> {
    let fixture = mathjax_fixture()?;
    fixture.reject_unique_mutations(
        RUST_INPUTS[super::super::super::super::source::RESOURCE_BYTES_INPUT_INDEX],
        &[(
            "snapshot.identity.modified.is_some() && weight <= CACHE_BYTES as usize",
            "!snapshot.identity.modified.is_some() && weight <= CACHE_BYTES as usize",
            "resource-loader:cache",
        )],
    )
}

#[test]
fn snapshot_loader_rejects_missing_identity_and_cache_hit_guards()
-> Result<(), Box<dyn std::error::Error>> {
    let fixture = mathjax_fixture()?;
    let input = RUST_INPUTS[super::super::super::super::source::RESOURCE_BYTES_INPUT_INDEX];
    fixture.reject_unique_mutations(input, &[
        (
            "let before = Identity::from_file(&file)?;",
            "let before = file;",
            "resource-loader:metadata",
        ),
        (
            "let before = Identity::from_file(&file)?;",
            "let before = Identity::from_file(&file).unwrap();",
            "resource-loader:metadata",
        ),
        (
            "if let Some(snapshot) = Self::cached(cache, path, &before) {\n            return Ok(snapshot);\n        }",
            "let snapshot = Self::cached(cache, path, &before);",
            "resource-loader:cache",
        ),
        (
            "before != after || before.len != bytes.len() as u64",
            "before",
            "resource-loader:changed",
        ),
    ])
}

#[test]
fn snapshot_identity_rejects_handle_and_regular_file_guard_drift()
-> Result<(), Box<dyn std::error::Error>> {
    let fixture = mathjax_fixture()?;
    fixture.reject_unique_mutations(
        RUST_INPUTS[super::super::super::super::source::RESOURCE_BYTES_INPUT_INDEX],
        &[
            (
                "same_file::Handle::from_file(file.try_clone()?)?",
                "same_file::Handle::from_file(other.try_clone()?)?",
                "resource-loader:metadata",
            ),
            (
                "regular_file_metadata(file)?",
                "file.metadata()?",
                "resource-loader:metadata",
            ),
            ("metadata.is_file()", "true", "resource-loader:metadata"),
            (
                "std::io::ErrorKind::InvalidInput",
                "std::io::ErrorKind::Other",
                "resource-loader:metadata",
            ),
        ],
    )
}

#[test]
fn snapshot_loader_rejects_non_call_identity_and_wrong_windows_field()
-> Result<(), Box<dyn std::error::Error>> {
    let fixture = mathjax_fixture()?;
    fixture.reject_unique_mutations(
        RUST_INPUTS[super::super::super::super::source::RESOURCE_BYTES_INPUT_INDEX],
        &[
            ("Ok(Self {", "return Ok(Self {", "resource-loader:metadata"),
            (
                "windows: same_file::Handle::from_file(file.try_clone()?)?,",
                "incorrect_windows: same_file::Handle::from_file(file.try_clone()?)?,",
                "resource-loader:metadata",
            ),
            (
                "let before = Identity::from_file(&file)?;",
                "let before = file?;",
                "resource-loader:metadata",
            ),
        ],
    )
}

#[test]
fn snapshot_loader_rejects_missing_snapshot_and_cache_methods()
-> Result<(), Box<dyn std::error::Error>> {
    let fixture = mathjax_fixture()?;
    fixture.reject_unique_mutations(
        RUST_INPUTS[super::super::super::super::source::RESOURCE_BYTES_INPUT_INDEX],
        &[
            (
                "pub(crate) fn snapshot(path: &Path)",
                "pub(crate) fn renamed_snapshot(path: &Path)",
                "missing-method:ResourceBytes::snapshot",
            ),
            (
                "fn read_snapshot(mut file: File, before: Identity)",
                "fn renamed_read_snapshot(mut file: File, before: Identity)",
                "missing-method:ResourceBytes::read_snapshot",
            ),
            (
                "fn cached(\n",
                "fn renamed_cached(\n",
                "missing-method:ResourceBytes::cached",
            ),
        ],
    )
}
