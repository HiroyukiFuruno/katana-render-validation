use super::*;

const SNAPSHOT_IDENTITY_SHAPE_MUTATIONS: &[(&str, &str, &str)] = &[
    (
        "struct Identity {",
        "struct OtherIdentity {",
        "resource-loader:metadata",
    ),
    (
        "len: metadata.len(),",
        "length: metadata.len(),",
        "resource-loader:metadata",
    ),
    (
        "modified: metadata.modified().ok(),",
        "modified: metadata.modified(),",
        "resource-loader:metadata",
    ),
    (
        "created: metadata.created().ok(),",
        "created: other,",
        "resource-loader:metadata",
    ),
    (
        "unix: (\n                metadata.dev(),",
        "os_identity: (\n                metadata.dev(),",
        "resource-loader:metadata",
    ),
    (
        "windows: same_file::Handle::from_file(file.try_clone()?)?,",
        "windows: same_file::Handle::from_file(other.try_clone()?)?,",
        "resource-loader:metadata",
    ),
];

#[test]
fn rejects_resource_reader_and_snapshot_identity_shape_drift()
-> Result<(), Box<dyn std::error::Error>> {
    let fixture = mathjax_fixture()?;
    fixture.reject_unique_mutations(RUST_INPUTS[9], RESOURCE_READER_SHAPE_MUTATIONS)?;
    fixture.reject_unique_mutations(
        RUST_INPUTS[super::super::source::RESOURCE_BYTES_INPUT_INDEX],
        SNAPSHOT_IDENTITY_SHAPE_MUTATIONS,
    )
}
