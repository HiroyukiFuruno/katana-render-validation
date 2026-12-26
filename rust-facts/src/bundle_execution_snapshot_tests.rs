use super::*;

const RESOURCE_BYTES_MUTATIONS: &[(&str, &str, &str)] = &[
    (
        "#[derive(PartialEq, Eq)]",
        "#[derive(PartialEq)]",
        "resource-loader:metadata",
    ),
    (
        "let file = File::open(path)?;",
        "let file = File::open(other)?;",
        "resource-loader:snapshot",
    ),
    (
        "let mut file = File::open(path)?;",
        "let mut file = File::open(other)?;",
        "resource-loader:bytes-read",
    ),
    (
        "let bytes = Self::read_contents(&mut file)?;",
        "let bytes = Self::read_contents(&mut other)?;",
        "resource-loader:bytes-read",
    ),
    (
        "        Self::read_contents(&mut file)\n",
        "        Self::read_contents(&mut other)\n",
        "resource-loader:bytes-read",
    ),
    (
        "file.read_to_end(&mut bytes)?",
        "other.read_to_end(&mut bytes)?",
        "resource-loader:bytes-read",
    ),
    (
        "Sha256::digest(self.bytes())",
        "Sha256::digest(other.bytes())",
        "resource-loader:digest",
    ),
    (
        "String::from_utf8(bytes)",
        "String::from_utf8(other)",
        "resource-loader:content",
    ),
    (
        "snapshot.identity == *identity",
        "snapshot.identity != *identity",
        "resource-loader:cache",
    ),
    (
        "let snapshot = Self::read_snapshot(file, before)?;",
        "let snapshot = Self::read_snapshot(other, before)?;",
        "resource-loader:snapshot",
    ),
    (
        "let after = Identity::from_file(&file)?;",
        "let after = Identity::from_file(&other)?;",
        "resource-loader:metadata",
    ),
    (
        "let after = Identity::from_file(&file)?;",
        "let after = Identity::from_file(&file).unwrap();",
        "resource-loader:metadata",
    ),
    (
        "before != after || before.len != bytes.len() as u64",
        "before == after || before.len != bytes.len() as u64",
        "resource-loader:changed",
    ),
    (
        "if let Some(snapshot) = Self::cached(cache, path, &before)",
        "if let Some(snapshot) = Self::cached(cache, other, &before)",
        "resource-loader:cache",
    ),
    (
        "Self::remember(cache, path, &snapshot)",
        "Self::remember(cache, other, &snapshot)",
        "resource-loader:snapshot",
    ),
    (
        "cache.insert(path.to_path_buf(), snapshot.clone())",
        "cache.insert(other.to_path_buf(), snapshot.clone())",
        "resource-loader:cache",
    ),
    (
        "ResourceContent::Text(Arc::new(text))",
        "ResourceContent::Text(Arc::new(other))",
        "resource-loader:content",
    ),
    (
        "Ok(Arc::clone(text))",
        "Ok(Arc::clone(other))",
        "resource-loader:accessors",
    ),
    (
        "self.digest.get_or_init(|| {",
        "self.digest.get_or_init(|other| {",
        "resource-loader:accessors",
    ),
    (
        "stream did not contain valid UTF-8",
        "stream contained invalid text",
        "resource-loader:bytes-text",
    ),
    (
        "ResourceContent::Binary(bytes) => bytes,",
        "ResourceContent::Binary(bytes) => other,",
        "resource-loader:accessors",
    ),
    (
        "ResourceContent::Text(text) => Ok(Arc::clone(text)),",
        "ResourceContent::Text(text) => Ok(Arc::clone(other)),",
        "resource-loader:accessors",
    ),
    (
        "Err(error) => ResourceContent::Binary(error.into_bytes()),",
        "Err(error) => ResourceContent::Binary(other.into_bytes()),",
        "resource-loader:content",
    ),
];

#[test]
fn mathjax_loader_rejects_changed_byte_acquisition() -> Result<(), Box<dyn std::error::Error>> {
    let fixture = mathjax_fixture()?;
    fixture.reject_unique_mutations(
        RUST_INPUTS[super::super::source::RESOURCE_BYTES_INPUT_INDEX],
        RESOURCE_BYTES_MUTATIONS,
    )?;
    fixture.reject_unique_mutations(
        RUST_INPUTS[super::super::source::RESOURCE_BYTES_INPUT_INDEX],
        resource_snapshot_shape_mutations::METADATA_CASES,
    )?;
    fixture.reject_unique_mutations(
        RUST_INPUTS[super::super::source::RESOURCE_BYTES_INPUT_INDEX],
        resource_snapshot_shape_mutations::CACHE_CASES,
    )
}
